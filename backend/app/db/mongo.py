"""MongoDB connection helpers."""

from __future__ import annotations

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from app.config import Settings, get_settings


def create_client(settings: Settings | None = None) -> MongoClient:
    settings = settings or get_settings()
    # serverSelectionTimeoutMS keeps startup from hanging if Mongo is down.
    return MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)


def get_database(client: MongoClient, settings: Settings | None = None) -> Database:
    settings = settings or get_settings()
    return client[settings.mongo_db]


def get_collection(client: MongoClient, settings: Settings | None = None) -> Collection:
    settings = settings or get_settings()
    return client[settings.mongo_db][settings.mongo_collection]
