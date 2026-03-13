from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
import os
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://192.168.2.11:27017")
DB_NAME = os.getenv("DB_NAME", "zeon_db")
CP_COLLECTION_NAME = os.getenv("CP_COLLECTION_NAME", "cp_details")

mongo_client = None
db = None
cp_collection = None
session_collection = None
user_collection = None

def connect_db():
    global mongo_client, db, cp_collection, session_collection, user_collection

    try:
        print(f"Connecting to MongoDB at: {MONGO_URI}")
        mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        mongo_client.admin.command("ping")
        print("Successfully connected to MongoDB")

        db = mongo_client[DB_NAME]
        cp_collection = db[CP_COLLECTION_NAME]
        session_collection = db["session_data"]
        user_collection = db["user_db"]

        try:
            cp_collection.create_index("Charge Point id")
        except Exception as ie:
            print(f"Warning: cp_collection index: {ie}")
        try:
            session_collection.create_index(
                [("cp_id", 1), ("connector_id", 1), ("session_start_time", 1)],
                unique=True,
            )
        except Exception as ie:
            print(f"Warning: session_collection index: {ie}")
        try:
            user_collection.create_index("email", unique=True)
        except Exception as ie:
            print(f"Warning: user_collection index: {ie}")

        cp_count = cp_collection.count_documents({})
        print(f"MongoDB ready | CP records: {cp_count}")

    except (ConnectionFailure, ServerSelectionTimeoutError) as e:
        print(f"Failed to connect to MongoDB: {e}")
        mongo_client = None
        db = None
        cp_collection = None
        session_collection = None
        user_collection = None
    except Exception as e:
        print(f"Unexpected error connecting to MongoDB: {e}")
        mongo_client = None
        db = None
        cp_collection = None
        session_collection = None
        user_collection = None
