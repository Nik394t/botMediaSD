from __future__ import annotations

import firebase_admin
from firebase_admin import credentials, firestore


class FirebaseClient:
    def __init__(self, project_id: str | None = None) -> None:
        self._project_id = project_id
        self._app = self._init_app(project_id)
        self._db = firestore.client(self._app)

    @staticmethod
    def _init_app(project_id: str | None):
        if firebase_admin._apps:
            return firebase_admin.get_app()

        cred = credentials.ApplicationDefault()
        options = {"projectId": project_id} if project_id else None
        return firebase_admin.initialize_app(cred, options)

    @property
    def db(self):
        return self._db
