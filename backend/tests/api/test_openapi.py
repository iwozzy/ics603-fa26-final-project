import json
import subprocess
import sys
from pathlib import Path

from lumiere.main import create_app
from tests.api.conftest import Api


def test_openapi_search_only_has_200_and_500(api: Api) -> None:
    document = create_app(api.services).openapi()
    assert document["info"]["title"] == "Lumiere"
    assert set(document["paths"]["/api/v1/people/search"]["get"]["responses"]) == {
        "200",
        "500",
    }


def test_openapi_timeline_contract(api: Api) -> None:
    document = create_app(api.services).openapi()
    operation = document["paths"]["/api/v1/timeline"]["get"]
    assert operation["operationId"] == "listTimeline"
    assert set(operation["responses"]) == {"200", "500"}
    assert "content" not in operation["responses"]["500"]
    schemas = document["components"]["schemas"]
    page = schemas["TimelineResponse"]
    assert set(page["required"]) == {
        "items",
        "older_cursor",
        "newer_cursor",
        "as_of",
        "anchor_index",
    }
    movie = schemas[page["properties"]["items"]["items"]["$ref"].rsplit("/", 1)[1]]
    movie_id = movie["properties"]["id"]
    assert movie_id["type"] == "integer"
    assert movie_id["minimum"] == 1
    assert movie_id["maximum"] == 9007199254740991
    assert movie["properties"]["release_date"]["format"] == "date"
    for name, field_type in (("overview", "string"), ("poster_image_url", "string")):
        assert {schema["type"] for schema in movie["properties"][name]["anyOf"]} == {
            field_type,
            "null",
        }
    for name, field_type in (
        ("older_cursor", "string"),
        ("newer_cursor", "string"),
        ("as_of", "string"),
        ("anchor_index", "integer"),
    ):
        assert {schema["type"] for schema in page["properties"][name]["anyOf"]} == {
            field_type,
            "null",
        }
    parameters = {
        parameter["name"]: parameter["schema"] for parameter in operation["parameters"]
    }
    assert set(parameters) == {
        "limit",
        "cursor",
        "direction",
        "anchor_date",
        "anchor_id",
        "q",
    }
    assert {schema["type"] for schema in parameters["q"]["anyOf"]} == {
        "string",
        "null",
    }
    assert parameters["limit"]["default"] == 20
    assert parameters["limit"]["minimum"] == 1
    assert parameters["limit"]["maximum"] == 100


def test_export_is_inert_and_deterministic() -> None:
    script = Path(__file__).resolve().parents[2] / "scripts/export_openapi.py"
    guard = """
import runpy
import sys

class NoRuntimeImports:
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {'lumiere.bootstrap', 'lumiere.config'}:
            raise AssertionError('OpenAPI export imported runtime composition or settings')

sys.meta_path.insert(0, NoRuntimeImports())
runpy.run_path(sys.argv[1], run_name='__main__')
"""
    command = [sys.executable, "-c", guard, str(script)]
    sandbox_env = {"PATH": str(Path(sys.executable).parent)}
    subprocess.run(command, check=True, env=sandbox_env)
    contract = script.parents[2] / "openapi.json"
    first = contract.read_bytes()
    subprocess.run(command, check=True, env=sandbox_env)
    assert contract.read_bytes() == first
    assert json.loads(first)["info"]["title"] == "Lumiere"


def test_openapi_movie_contract(api: Api) -> None:
    document = create_app(api.services).openapi()
    operation = document["paths"]["/api/v1/movies/search"]["get"]
    assert operation["operationId"] == "searchMovies"
    assert set(operation["responses"]) == {"200", "500"}
    assert [p["name"] for p in operation["parameters"]] == ["query"]
    candidate = document["components"]["schemas"]["MovieSearchCandidateResponse"]
    assert set(candidate["required"]) == {
        "provider",
        "provider_id",
        "title",
        "release_date",
        "poster_image_url",
        "overview",
    }
    assert "release_year" not in candidate["properties"]


def test_openapi_photo_search_contract(api: Api) -> None:
    document = create_app(api.services).openapi()
    operation = document["paths"]["/api/v1/movies/search"]["post"]
    assert operation["operationId"] == "searchMoviesByPhoto"
    assert set(operation["responses"]) == {"200", "413", "500"}
    assert operation["requestBody"]["required"] is True
    content = operation["requestBody"]["content"]
    assert set(content) == {"multipart/form-data"}
    ref = content["multipart/form-data"]["schema"]["$ref"].rsplit("/", 1)[1]
    form = document["components"]["schemas"][ref]
    assert form["required"] == ["image"]
    image = form["properties"]["image"]
    assert image["type"] == "string"
    assert image.get("format") == "binary" or image.get("contentMediaType") == (
        "application/octet-stream"
    )
    response = document["components"]["schemas"]["SearchMoviesResponse"]
    assert "query" not in response.get("required", [])


def test_movie_search_contract_has_catalog_rows_and_optional_titles(api: Api) -> None:
    schemas = create_app(api.services).openapi()["components"]["schemas"]
    response = schemas["SearchMoviesResponse"]
    assert response["properties"]["movies"]["maxItems"] == 7
    [query] = [
        branch
        for branch in response["properties"]["query"]["anyOf"]
        if branch.get("type") == "string"
    ]
    assert query["maxLength"] == 2000
    assert "extracted_titles" not in response["required"]
    [titles] = [
        branch
        for branch in response["properties"]["extracted_titles"]["anyOf"]
        if branch.get("type") == "array"
    ]
    assert titles["maxItems"] == 20
    assert titles["items"]["minLength"] == 1
    candidate = schemas["MovieSearchCandidateResponse"]["properties"]
    assert candidate["provider_id"]["type"] == "integer"
    for name in ("provider", "provider_id"):
        assert "anyOf" not in candidate[name]
    assert candidate["title"].get("anyOf") is None


def test_openapi_watchlist_and_profile_contracts(api: Api) -> None:
    document = create_app(api.services).openapi()
    save = document["paths"]["/api/v1/watchlist"]["post"]
    profile = document["paths"]["/api/v1/profile"]["get"]
    assert save["operationId"] == "saveMovie"
    assert profile["operationId"] == "getProfile"
    assert set(document["paths"]["/api/v1/watchlist"]) == {"post", "delete", "patch"}
    for operation in (save, profile):
        assert set(operation["responses"]) == {"200", "500"}
        assert "content" not in operation["responses"]["500"]
    schemas = document["components"]["schemas"]
    request = schemas["SaveMovieRequest"]
    assert set(request["required"]) == {"provider", "provider_id", "seen"}
    assert request["additionalProperties"] is False
    assert request["properties"]["seen"]["type"] == "boolean"
    watchlist = schemas["WatchlistResponse"]
    assert watchlist["properties"]["limit"]["const"] == 100
    assert watchlist["properties"]["movies"]["maxItems"] == 100
    following = schemas["FollowingResponse"]
    assert following["properties"]["limit"]["const"] == 50
    assert following["properties"]["people"]["maxItems"] == 50
    movie = schemas[
        watchlist["properties"]["movies"]["items"]["$ref"].rsplit("/", 1)[1]
    ]
    assert set(movie["properties"]) == {
        "id",
        "provider",
        "provider_id",
        "title",
        "release_date",
        "poster_image_url",
        "overview",
        "seen",
    }
    assert "release_date" in movie["required"]
    response = schemas["ProfileResponse"]
    assert set(response["required"]) == {"following", "watchlist"}
    assert response["properties"]["following"]["$ref"].endswith("/FollowingResponse")
    assert response["properties"]["watchlist"]["$ref"].endswith("/WatchlistResponse")


def test_openapi_watchlist_mutation_contracts(api: Api) -> None:
    document = create_app(api.services).openapi()
    path = document["paths"]["/api/v1/watchlist"]
    for method, operation_id, requests in (
        ("delete", "removeMovie", {"RemoveMovieRequest", "RemoveMovieByIdRequest"}),
        ("patch", "setMovieSeen", {"SaveMovieRequest", "SaveMovieByIdRequest"}),
    ):
        op = path[method]
        assert op["operationId"] == operation_id
        assert set(op["responses"]) == {"204", "500"}
        assert "content" not in op["responses"]["204"]
        assert "content" not in op["responses"]["500"]
        assert op["requestBody"]["required"] is True
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        assert {ref["$ref"].rsplit("/", 1)[1] for ref in schema["anyOf"]} == requests
    save = path["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert {ref["$ref"].rsplit("/", 1)[1] for ref in save["anyOf"]} == {
        "SaveMovieRequest",
        "SaveMovieByIdRequest",
    }
    schemas = document["components"]["schemas"]
    remove = schemas["RemoveMovieRequest"]
    assert set(remove["required"]) == {"provider", "provider_id"}
    assert set(remove["properties"]) == {"provider", "provider_id"}
    assert remove["additionalProperties"] is False
    for name, fields in (
        ("RemoveMovieByIdRequest", {"id"}),
        ("SaveMovieByIdRequest", {"id", "seen"}),
    ):
        by_id = schemas[name]
        assert set(by_id["required"]) == set(by_id["properties"]) == fields
        assert by_id["additionalProperties"] is False
        assert by_id["properties"]["id"]["minimum"] == 1
        assert by_id["properties"]["id"]["maximum"] == 9007199254740991


def test_watchlist_movies_keep_strict_catalog_identity(api: Api) -> None:
    schemas = create_app(api.services).openapi()["components"]["schemas"]
    movie = schemas["WatchlistMovieResponse"]
    assert movie["properties"]["provider"] == {
        "$ref": "#/components/schemas/CatalogProvider"
    }
    assert movie["properties"]["provider_id"]["type"] == "integer"
    assert "anyOf" not in movie["properties"]["provider_id"]
    assert {"provider", "provider_id", "seen"} <= set(movie["required"])


def test_openapi_movie_details_contract(api: Api) -> None:
    document = create_app(api.services).openapi()
    operation = document["paths"]["/api/v1/movies/{movie_id}"]["get"]
    assert operation["operationId"] == "getMovieDetails"
    assert set(operation["responses"]) == {"200", "500"}
    assert "content" not in operation["responses"]["500"]
    parameters = {p["name"]: p for p in operation["parameters"]}
    assert parameters["movie_id"]["in"] == "path"
    assert parameters["movie_id"]["schema"]["minimum"] == 1
    assert parameters["movie_id"]["schema"]["maximum"] == 9007199254740991
    assert parameters["include"]["in"] == "query"
    assert parameters["include"]["required"] is False
    schemas = document["components"]["schemas"]
    details = schemas["MovieDetailsResponse"]
    assert set(details["required"]) == {
        "id",
        "title",
        "overview",
        "poster_image_url",
        "release_date",
    }
    assert "credits" in details["properties"]
    credit = schemas["MovieCreditResponse"]
    assert (
        set(credit["properties"])
        == set(credit["required"])
        == {
            "id",
            "provider",
            "provider_id",
            "name",
            "profile_image_url",
            "credit_type",
            "credit_character",
            "credit_order",
            "credit_department",
            "credit_job",
        }
    )
    assert set(credit["properties"]["credit_type"]["enum"]) == {"cast", "crew"}
    assert credit["properties"]["provider"] == {
        "$ref": "#/components/schemas/CatalogProvider"
    }
    assert credit["properties"]["provider_id"]["type"] == "integer"
    id_types = {item.get("type") for item in credit["properties"]["id"]["anyOf"]}
    assert id_types == {"integer", "null"}


def test_openapi_suggestions_contract(api: Api) -> None:
    document = create_app(api.services).openapi()
    path = document["paths"]["/api/v1/movies/suggestions"]
    assert set(path) == {"post"}
    operation = path["post"]
    assert operation["operationId"] == "suggestMovies"
    assert set(operation["responses"]) == {"200", "500"}
    assert "content" not in operation["responses"]["500"]
    assert "requestBody" not in operation
    assert "parameters" not in operation
    schema = document["components"]["schemas"]["SuggestMoviesResponse"]
    assert schema["required"] == ["movies"]
    assert schema["properties"]["movies"]["maxItems"] == 3
