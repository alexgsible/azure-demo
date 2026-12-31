"""Loads uploaded CSVs into the stats database and serves them to the web app."""
import json
import logging
import os

import azure.functions as func
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobClient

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


def answer(query):
    """Runs a query and returns its result as JSON."""
    status = 200
    try:
        connection = open_database(sign_in())
        try:
            body = query(connection.cursor())
        finally:
            connection.close()
    except ValueError as error:
        status, body = 400, {"error": str(error)}
    except Exception:
        logging.exception("Request failed")
        status, body = 500, {"error": "Something went wrong"}
    # Stats change about once a week, so browsers may reuse an answer briefly.
    headers = {"Cache-Control": "public, max-age=300" if status == 200 else "no-store"}
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json", headers=headers)


@app.route(route="filters", methods=["GET"])
def get_filters(req: func.HttpRequest) -> func.HttpResponse:
    return answer(stats_api.filters)


@app.route(route="players", methods=["GET"])
def get_players(req: func.HttpRequest) -> func.HttpResponse:
    return answer(lambda cursor: stats_api.players(cursor, req.params))


@app.route(route="players/{player_id}", methods=["GET"])
def get_player(req: func.HttpRequest) -> func.HttpResponse:
    return answer(lambda cursor: stats_api.player_weeks(cursor, req.route_params["player_id"], req.params))
