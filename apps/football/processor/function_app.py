"""Loads uploaded CSVs into the stats database and serves them to the web app."""
import json
import logging
import os

import azure.functions as func
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobClient

import guard
import loader
import stats_api

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def sign_in():
    return ManagedIdentityCredential(client_id=os.environ["AZURE_CLIENT_ID"])


def open_database(credential):
    token = credential.get_token("https://database.windows.net/.default").token
    return loader.connect(os.environ["SQL_STATS_SERVER"], os.environ["SQL_STATS_DATABASE"], token)


@app.queue_trigger(arg_name="message", queue_name="%UPLOADS_QUEUE%", connection="UPLOADS")
def load_csv(message: func.QueueMessage) -> None:
    # Storage announces each upload as an Event Grid event on the queue. If this
    # raises, the message goes back on the queue and is tried up to 5 times.
    url = json.loads(message.get_body())["data"]["url"]
    logging.info("Loading %s", url)

    credential = sign_in()
    text = BlobClient.from_blob_url(url, credential=credential).download_blob().readall().decode("utf-8-sig")
    connection = open_database(credential)
    try:
        count = loader.load(connection, text)
    finally:
        connection.close()
    logging.info("Loaded %d rows from %s", count, url)


def answer(req, name, query):
    """Runs a query, or reuses a recent answer, and returns it as JSON."""

    def work_out():
        connection = open_database(sign_in())
        try:
            return json.dumps(query(connection.cursor()))
        finally:
            connection.close()

    # Only known filters count, so extra parameters cannot dodge the memory.
    key = (name, *(req.params.get(field, "") for field in stats_api.FILTERS))
    headers = {"Cache-Control": "no-store"}
    try:
        status, body = 200, guard.get(key, guard.visitor(req.headers.get("X-Forwarded-For")), work_out)
        headers["Cache-Control"] = "public, max-age=30"
    except ValueError as error:
        status, body = 400, json.dumps({"error": str(error)})
    except guard.TooManyRequests:
        status, body = 429, json.dumps({"error": "Too many requests. Try again in a minute."})
        headers["Retry-After"] = "60"
    except Exception:
        logging.exception("Request failed")
        status, body = 500, json.dumps({"error": "Something went wrong"})
    return func.HttpResponse(body, status_code=status, mimetype="application/json", headers=headers)


@app.route(route="filters", methods=["GET"])
def get_filters(req: func.HttpRequest) -> func.HttpResponse:
    return answer(req, "filters", stats_api.filters)


@app.route(route="players", methods=["GET"])
def get_players(req: func.HttpRequest) -> func.HttpResponse:
    return answer(req, "players", lambda cursor: stats_api.players(cursor, req.params))


@app.route(route="players/{player_id}", methods=["GET"])
def get_player(req: func.HttpRequest) -> func.HttpResponse:
    player_id = req.route_params["player_id"]
    return answer(req, f"players/{player_id}", lambda cursor: stats_api.player_weeks(cursor, player_id, req.params))


@app.route(route="projections", methods=["GET"])
def get_projections(req: func.HttpRequest) -> func.HttpResponse:
    return answer(req, "projections", lambda cursor: stats_api.projections(cursor, req.params))
