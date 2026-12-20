import os
from types import SimpleNamespace

os.environ.setdefault("MONGO_URI", "mongodb://localhost:27017/test_student_db")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

import pytest
from bson.objectid import ObjectId
from flask import abort

import app as app_module
from app import app


class InsertOneResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class FakeStudentsCollection:
    def __init__(self, documents):
        self.documents = [dict(document) for document in documents]

    def find(self):
        return [dict(document) for document in self.documents]

    def find_one(self, query):
        for document in self.documents:
            if document["_id"] == query["_id"]:
                return dict(document)
        return None

    def insert_one(self, document):
        new_document = dict(document)
        new_document.setdefault("_id", ObjectId())
        self.documents.append(new_document)
        return InsertOneResult(new_document["_id"])

    def find_one_or_404(self, query):
        for document in self.documents:
            if document["_id"] == query["_id"]:
                return dict(document)
        abort(404)

    def update_one(self, query, update):
        for document in self.documents:
            if document["_id"] == query["_id"]:
                document.update(update["$set"])
                break

    def delete_one(self, query):
        self.documents = [
            document
            for document in self.documents
            if document["_id"] != query["_id"]
        ]


class FakeAdmin:
    def __init__(self):
        self.should_fail = False

    def command(self, command_name):
        if self.should_fail:
            raise RuntimeError("Database unavailable")
        return {"ok": 1}


class FakeMongo:
    def __init__(self, collection):
        self.db = SimpleNamespace(students=collection)
        self.cx = SimpleNamespace(admin=FakeAdmin())


@pytest.fixture
def fake_mongo(monkeypatch):
    collection = FakeStudentsCollection(
        [
            {
                "_id": ObjectId("66fddff25f4b5f6a0a123456"),
                "name": "Test Student",
                "email": "test@student.com",
                "course": "Flask",
            }
        ]
    )
    fake = FakeMongo(collection)
    monkeypatch.setattr(app_module, "mongo", fake)
    return fake


@pytest.fixture
def client(fake_mongo):
    app.config.update(TESTING=True)
    with app.test_client() as test_client:
        yield test_client


def test_home_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Test Student" in response.data


def test_add_student_page(client):
    response = client.get("/add")
    assert response.status_code == 200


def test_add_student(client):
    response = client.post(
        "/add",
        data={"name": "New User", "email": "new@user.com", "course": "Python"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"New User" in response.data


def test_update_student(client):
    student_id = "66fddff25f4b5f6a0a123456"
    response = client.post(
        f"/update/{student_id}",
        data={
            "name": "Updated Name",
            "email": "updated@student.com",
            "course": "Updated Course",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Updated Name" in response.data


def test_delete_student(client, fake_mongo):
    result = fake_mongo.db.students.insert_one(
        {"name": "Temp User", "email": "temp@user.com", "course": "Temp Course"}
    )
    response = client.get(f"/delete/{result.inserted_id}", follow_redirects=True)
    assert response.status_code == 200
    assert b"Temp User" not in response.data


def test_health_success(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "connected"}


def test_health_failure(client, fake_mongo):
    fake_mongo.cx.admin.should_fail = True
    response = client.get("/health")
    assert response.status_code == 503
    assert response.get_json() == {"status": "error", "database": "unavailable"}