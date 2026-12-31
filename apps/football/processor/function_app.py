"""Loads each CSV uploaded to the raw container into the stats database."""
import json
import logging
import os

import azure.functions as func
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobClient

import loader

app = func.FunctionApp()


@app.queue_trigger(arg_name="message", queue_name="%UPLOADS_QUEUE%", connection="UPLOADS")
def load_csv(message: func.QueueMessage) -> None:
    # Storage announces each upload as an Event Grid event on the queue. If this
    # raises, the message goes back on the queue and is tried up to 5 times.
    url = json.loads(message.get_body())["data"]["url"]
    logging.info("Loading %s", url)

    credential = ManagedIdentityCredential(client_id=os.environ["AZURE_CLIENT_ID"])
    text = BlobClient.from_blob_url(url, credential=credential).download_blob().readall().decode("utf-8-sig")

    token = credential.get_token("https://database.windows.net/.default").token
    connection = loader.connect(os.environ["SQL_STATS_SERVER"], os.environ["SQL_STATS_DATABASE"], token)
    try:
        count = loader.load(connection, text)
    finally:
        connection.close()
    logging.info("Loaded %d rows from %s", count, url)
