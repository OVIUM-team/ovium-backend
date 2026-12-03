import os
import unittest
from datetime import date, datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event

from app.config import Settings
from app.main import app
from app.models.animals import animals, identifiers
from app.models.auth import account_ranches, accounts, auth_engine, ranches
from app.routes.publico import reset_limits
from app.services.auth import password_hasher
from test_migrations import migrate

PEN = {
    "nombre": "Corral 1", "animales": 12, "dieta": "lactancia",
    "alimentos": {
        "forraje": {"kg": 600, "capacidad": 1000},
        "concentrado": {"kg": 300, "capacidad": 500},
        "mineral": {"kg": 30, "capacidad": 50},
    },
}


class RanchModulesApiTest(unittest.TestCase):
    def setUp(self):
        reset_limits()
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        url = f"sqlite:///{self.directory.name}/modules.sqlite"
        self.engine = auth_engine(url)
        self.addCleanup(auth_engine.cache_clear)
        self.addCleanup(self.engine.dispose)

        @event.listens_for(self.engine, "connect")
        def fk(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        migrate(self.engine)
        names = ("owner", "other", "tecnico", "ranch", "ranch2", "a", "b", "baja", "foreign")
        self.ids = ids = {key: str(uuid4()) for key in names}
        with self.engine.begin() as c:
            hashed = password_hasher.hash("test-password")
            for user, role in (("owner", "productor"), ("other", "productor"), ("tecnico", "tecnico")):
                c.execute(accounts.insert().values(id=ids[user], nombre=user, email=user, tipo=role, password_hash=hashed))
            for ranch, owner in (("ranch", "owner"), ("ranch2", "other")):
                c.execute(ranches.insert().values(id=ids[ranch], nombre=ranch, propietario_id=ids[owner]))
            c.execute(account_ranches.insert().values(
                id=str(uuid4()), usuario_id=ids["tecnico"], rancho_id=ids["ranch"], rol="tecnico",
                puede_leer=True, puede_capturar=False))
            for animal, ranch, state in (("a", "ranch", "activo"), ("b", "ranch", "activo"),
                                         ("baja", "ranch", "baja"), ("foreign", "ranch2", "activo")):
                c.execute(animals.insert().values(id=ids[animal], rancho_id=ids[ranch], sexo="hembra", estado=state,
                                                 fecha_nacimiento=date(2026, 1, 1)))
            c.execute(identifiers.insert().values(id=str(uuid4()), animal_id=ids["a"], tipo="SINIIGA", valor="MX-5521"))
            c.execute(identifiers.insert().values(id=str(uuid4()), animal_id=ids["a"], tipo="arete", valor="A-1001"))
        with patch.dict(os.environ, DATABASE_URL=url, JWT_SECRET="temporary-signing-secret-for-modules-api"):
            settings = Settings()
        patcher = patch.object(app.state, "settings", settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.headers = {}
        for user in ("owner", "other", "tecnico"):
            response = self.client.post("/auth/login", json={"username": user, "password": "test-password"})
            self.assertEqual(response.status_code, 200, response.text)
            self.headers[user] = {"Authorization": f"Bearer {response.json()['access_token']}"}
        self.base = f"/ranchos/{ids['ranch']}"

    def call(self, method, path, user="owner", **kwargs):
        return self.client.request(method, self.base + path, headers=self.headers[user], **kwargs)

    # --- salud -----------------------------------------------------------------------------
    def test_health_status_history_and_permissions(self):
        a = self.ids["a"]
        self.assertEqual(self.call("GET", "/salud").json(), {})
        first = self.call("POST", f"/animales/{a}/salud", json={"estado": "enfermo", "nota": "cojea"})
        self.assertEqual(first.status_code, 201, first.text)
        self.call("POST", f"/animales/{a}/salud", json={"estado": "tratamiento", "nota": "  penicilina "})
        overview = self.call("GET", "/salud").json()
        self.assertEqual(list(overview), [a])
        self.assertEqual(overview[a]["estado"], "tratamiento")
        self.assertEqual(overview[a]["nota"], "penicilina")
        self.assertEqual([h["estado"] for h in overview[a]["historial"]], ["tratamiento", "enfermo"])
        self.assertTrue(overview[a]["fecha"].endswith("Z"))
        # El técnico solo lee; el productor de otro rancho no ve nada.
        self.assertEqual(self.call("GET", "/salud", user="tecnico").status_code, 200)
        self.assertEqual(self.call("POST", f"/animales/{a}/salud", user="tecnico", json={"estado": "enfermo"}).status_code, 403)
        self.assertEqual(self.call("GET", "/salud", user="other").status_code, 403)

    def test_health_status_rejects_bad_requests(self):
        post = lambda animal, body: self.call("POST", f"/animales/{self.ids[animal]}/salud", json=body)
        self.assertEqual(post("a", {"estado": "muerto"}).status_code, 422)
        self.assertEqual(post("a", {"estado": "enfermo", "extra": 1}).status_code, 422)
        self.assertEqual(post("baja", {"estado": "enfermo"}).status_code, 409)
        self.assertEqual(post("foreign", {"estado": "enfermo"}).status_code, 404)
        self.assertEqual(self.call("GET", "/salud").json(), {})

    # --- intervalos ------------------------------------------------------------------------
    def test_intervals(self):
        self.assertEqual(self.call("GET", "/intervalos-sanitarios").json(), {})
        self.assertEqual(self.call("PUT", "/intervalos-sanitarios/vacunacion", json={"dias": 120}).json(),
                         {"tipo": "vacunacion", "dias": 120})
        self.call("PUT", "/intervalos-sanitarios/vacunacion", json={"dias": 150})
        self.assertEqual(self.call("GET", "/intervalos-sanitarios").json(), {"vacunacion": 150})
        self.assertEqual(self.call("PUT", "/intervalos-sanitarios/tratamiento", json={"dias": 5}).status_code, 422)
        self.assertEqual(self.call("PUT", "/intervalos-sanitarios/selenio", json={"dias": 0}).status_code, 422)
        self.assertEqual(self.call("PUT", "/intervalos-sanitarios/selenio", user="tecnico", json={"dias": 30}).status_code, 403)
        self.assertEqual(self.call("DELETE", "/intervalos-sanitarios/vacunacion").status_code, 204)
        self.assertEqual(self.call("GET", "/intervalos-sanitarios").json(), {})

    # --- recordatorios ---------------------------------------------------------------------
    def test_reminders_are_personal(self):
        body = {"texto": "Vacunar corral 1", "vence_en": "2026-12-10T14:00:00Z", "tipo": "Fecha y hora"}
        created = self.call("POST", "/recordatorios", json=body)
        self.assertEqual(created.status_code, 201, created.text)
        reminder = created.json()
        self.assertEqual((reminder["estado"], reminder["vence_en"]), ("pendiente", "2026-12-10T14:00:00Z"))
        # La fecha de creación es la hora actual en UTC, sin depender de la zona horaria de la base.
        created_at = datetime.fromisoformat(reminder["creado_en"].replace("Z", "+00:00"))
        self.assertLess(abs((datetime.now(timezone.utc) - created_at).total_seconds()), 60)
        # Con zona horaria distinta se guarda en UTC.
        local = self.call("POST", "/recordatorios", json={**body, "vence_en": "2026-12-10T08:00:00-06:00"}).json()
        self.assertEqual(local["vence_en"], "2026-12-10T14:00:00Z")
        # Sin zona horaria no se acepta (sería ambiguo).
        self.assertEqual(self.call("POST", "/recordatorios", json={**body, "vence_en": "2026-12-10T08:00:00"}).status_code, 422)
        # El técnico (que puede leer) no ve los del productor.
        self.assertEqual(self.call("GET", "/recordatorios", user="tecnico").json(), [])
        self.assertEqual(self.call("PATCH", f"/recordatorios/{reminder['id']}", user="tecnico", json={"estado": "hecho"}).status_code, 404)
        done = self.call("PATCH", f"/recordatorios/{reminder['id']}", json={"estado": "hecho"})
        self.assertEqual(done.json()["estado"], "hecho")
        later = self.call("PATCH", f"/recordatorios/{reminder['id']}", json={"estado": "pendiente", "vence_en": "2026-12-11T00:00:00Z"})
        self.assertEqual((later.json()["estado"], later.json()["vence_en"]), ("pendiente", "2026-12-11T00:00:00Z"))
        self.assertEqual(self.call("PATCH", f"/recordatorios/{reminder['id']}", json={}).status_code, 422)
        self.assertEqual(len(self.call("GET", "/recordatorios").json()), 2)
        self.assertEqual(self.call("DELETE", f"/recordatorios/{reminder['id']}").status_code, 204)
        self.assertEqual(self.call("DELETE", f"/recordatorios/{reminder['id']}").status_code, 404)
        self.assertEqual(len(self.call("GET", "/recordatorios").json()), 1)

    # --- corrales y sensores ---------------------------------------------------------------
    def test_pens(self):
        self.assertEqual(self.call("GET", "/corrales").json(), [])
        created = self.call("POST", "/corrales", json=PEN)
        self.assertEqual(created.status_code, 201, created.text)
        pen = created.json()
        self.assertEqual(pen["alimentos"]["forraje"], {"kg": 600, "capacidad": 1000})
        replaced = self.call("PUT", f"/corrales/{pen['id']}", json={**PEN, "nombre": "Corral A", "dieta": "engorda"})
        self.assertEqual((replaced.json()["nombre"], replaced.json()["dieta"]), ("Corral A", "engorda"))
        bad_diet = {**PEN, "dieta": "pan"}
        self.assertEqual(self.call("POST", "/corrales", json=bad_diet).status_code, 422)
        no_capacity = {**PEN, "alimentos": {**PEN["alimentos"], "mineral": {"kg": 1, "capacidad": 0}}}
        self.assertEqual(self.call("POST", "/corrales", json=no_capacity).status_code, 422)
        self.assertEqual(self.call("POST", "/corrales", user="tecnico", json=PEN).status_code, 403)
        self.assertEqual(self.call("GET", "/corrales", user="tecnico").json()[0]["id"], pen["id"])
        self.assertEqual(self.call("PUT", f"/corrales/{uuid4()}", json=PEN).status_code, 404)
        # Otro rancho no puede tocar este corral.
        other = f"/ranchos/{self.ids['ranch2']}/corrales/{pen['id']}"
        self.assertEqual(self.client.request("DELETE", other, headers=self.headers["other"]).status_code, 404)
        self.assertEqual(self.call("DELETE", f"/corrales/{pen['id']}").status_code, 204)
        self.assertEqual(self.call("GET", "/corrales").json(), [])

    def test_water_sensors(self):
        body = {"nombre": "Bebedero 1", "corral": "Corral 1", "litros": 135, "capacidad": 200}
        created = self.call("POST", "/sensores-agua", json=body)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(self.call("GET", "/sensores-agua").json()[0]["litros"], 135)
        self.assertEqual(self.call("POST", "/sensores-agua", json={**body, "litros": -1}).status_code, 422)
        self.assertEqual(self.call("DELETE", f"/sensores-agua/{created.json()['id']}").status_code, 204)
        self.assertEqual(self.call("GET", "/sensores-agua").json(), [])

    # --- aretes GPS ------------------------------------------------------------------------
    def test_gps_tags_one_per_animal_and_per_code(self):
        a, b = self.ids["a"], self.ids["b"]
        first = self.call("PUT", f"/animales/{a}/arete-gps", json={"etiqueta": "Arete 1", "codigo": "GPS-1"})
        self.assertEqual(first.status_code, 200, first.text)
        # El mismo código pasa a otro animal: el emparejamiento anterior se reemplaza.
        self.call("PUT", f"/animales/{b}/arete-gps", json={"etiqueta": "Arete 1", "codigo": "GPS-1"})
        tags = self.call("GET", "/aretes-gps").json()
        self.assertEqual([(t["animal_id"], t["codigo"]) for t in tags], [(b, "GPS-1")])
        # Un animal con otro arete: también se reemplaza.
        self.call("PUT", f"/animales/{b}/arete-gps", json={"etiqueta": "Arete 2", "codigo": "GPS-2"})
        self.assertEqual([t["codigo"] for t in self.call("GET", "/aretes-gps").json()], ["GPS-2"])
        self.assertEqual(self.call("PUT", f"/animales/{self.ids['baja']}/arete-gps", json={"etiqueta": "x", "codigo": "y"}).status_code, 409)
        self.assertEqual(self.call("PUT", f"/animales/{self.ids['foreign']}/arete-gps", json={"etiqueta": "x", "codigo": "y"}).status_code, 404)
        self.assertEqual(self.call("PUT", f"/animales/{a}/arete-gps", user="tecnico", json={"etiqueta": "x", "codigo": "y"}).status_code, 403)
        tag_id = self.call("GET", "/aretes-gps").json()[0]["id"]
        self.assertEqual(self.call("DELETE", f"/aretes-gps/{tag_id}").status_code, 204)
        self.assertEqual(self.call("DELETE", f"/aretes-gps/{tag_id}").status_code, 404)

    # --- ovinos pendientes de aprobación -----------------------------------------------------
    def sheep(self, arete="N-1", **extra):
        data = {"sexo": "hembra", "raza": "Dorper", "fecha_nacimiento": "2026-03-01",
                "identificadores": [{"tipo": "arete", "valor": arete}]}
        data.update(extra)
        return data

    def test_sheep_requests_are_saved_as_pending_and_do_not_create_animals(self):
        from sqlalchemy import func, select
        with self.engine.connect() as c:
            before = c.scalar(select(func.count()).select_from(animals))
        body = {"ovinos": [
            self.sheep("N-1", madre_arete=" A-1001 "),
            self.sheep("N-2", sexo="macho", raza="  ",
                       identificadores=[{"tipo": "arete", "valor": "N-2"}, {"tipo": "SINIIGA", "valor": "MX-9"},
                                        {"tipo": "folio", "valor": "F-7"}]),
        ]}
        response = self.call("POST", "/solicitudes-ovinos", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        created = response.json()
        self.assertEqual((created["estado"], created["total"]), ("pendiente", 2))
        by_arete = {o["arete"]: o for o in created["ovinos"]}
        self.assertEqual(by_arete["N-1"]["raza"], "Dorper")
        self.assertEqual(by_arete["N-1"]["madre_arete"], "A-1001")
        self.assertEqual((by_arete["N-2"]["siniiga"], by_arete["N-2"]["folio"], by_arete["N-2"]["raza"]),
                         ("MX-9", "F-7", None))
        self.assertTrue(all(o["estado"] == "pendiente" and o["animal_id"] is None for o in created["ovinos"]))
        self.assertEqual(len({o["solicitud_id"] for o in created["ovinos"]}), 1)
        listed = self.call("GET", "/solicitudes-ovinos").json()
        self.assertEqual(len(listed), 2)
        self.assertEqual(self.call("GET", "/solicitudes-ovinos", user="other").status_code, 403)
        with self.engine.connect() as c:
            self.assertEqual(c.scalar(select(func.count()).select_from(animals)), before)
        recent = datetime.fromisoformat(created["ovinos"][0]["fecha"].replace("Z", "+00:00"))
        self.assertLess(abs((datetime.now(timezone.utc) - recent).total_seconds()), 60)

    def test_sheep_requests_reject_taken_identifiers(self):
        first = self.call("POST", "/solicitudes-ovinos", json={"ovinos": [self.sheep("N-1")]})
        self.assertEqual(first.status_code, 201)
        for taken in (
            self.sheep("N-1"),                                                         # ya espera aprobación
            self.sheep("n-1"),                                                         # sin importar mayúsculas
            self.sheep("A-1001"),                                                      # ya es de un animal
            self.sheep("X-1", identificadores=[{"tipo": "SINIIGA", "valor": "mx-5521"}]),
        ):
            response = self.call("POST", "/solicitudes-ovinos", json={"ovinos": [taken]})
            self.assertEqual(response.status_code, 409, response.text)
            self.assertIn("ya está registrado", response.json()["detail"])
        self.assertEqual(len(self.call("GET", "/solicitudes-ovinos").json()), 1)

    def test_sheep_requests_validate_input_and_permissions(self):
        post = lambda body, user="owner": self.call("POST", "/solicitudes-ovinos", user=user, json=body)
        self.assertEqual(post({"ovinos": [self.sheep("N-1")]}, user="tecnico").status_code, 403)
        self.assertEqual(self.client.post(self.base + "/solicitudes-ovinos", json={"ovinos": [self.sheep()]}).status_code, 401)
        self.assertEqual(self.client.post(
            f"/ranchos/{self.ids['ranch2']}/solicitudes-ovinos", headers=self.headers["owner"],
            json={"ovinos": [self.sheep()]}).status_code, 403)
        bad = [
            {"ovinos": []},
            {"ovinos": [self.sheep(sexo="otro")]},
            {"ovinos": [self.sheep(identificadores=[])]},
            {"ovinos": [self.sheep(fecha_nacimiento="2999-01-01")]},
            {"ovinos": [self.sheep(identificadores=[{"tipo": "arete", "valor": "1"}, {"tipo": "arete", "valor": "2"}])]},
            {"ovinos": [self.sheep("N-1"), self.sheep("n-1")]},                       # repetido en la lista
            {"ovinos": [self.sheep(f"N-{i}") for i in range(101)]},
            {"ovinos": [self.sheep()], "extra": 1},
        ]
        for body in bad:
            self.assertEqual(post(body).status_code, 422, body)
        self.assertEqual(self.call("GET", "/solicitudes-ovinos").json(), [])

    # --- búsqueda pública ------------------------------------------------------------------
    def find(self, code):
        return self.client.get(f"/publico/animales/{code}")  # sin Authorization a propósito

    def test_public_lookup_needs_no_login_and_hides_private_data(self):
        for code in ("MX-5521", "mx5521", " 5521 ", "484 5521", "A-1001", "a1001"):
            response = self.find(code)
            self.assertEqual(response.status_code, 200, (code, response.text))
            animal = response.json()
            self.assertEqual(animal["id"], self.ids["a"])
        self.assertEqual({i["valor"] for i in animal["identificadores"]}, {"MX-5521", "A-1001"})
        self.assertEqual(animal["fecha_nacimiento"], "2026-01-01")
        for secret in ("criador", "propietario", "rancho", "rancho_id", "pesajes", "usuario_id", "password_hash"):
            self.assertNotIn(secret, animal)
        self.assertEqual(self.find("NO-EXISTE").status_code, 404)
        self.assertEqual(self.find("%20---%20").status_code, 422)

    def test_public_lookup_is_ambiguous_for_shared_folios(self):
        with self.engine.begin() as c:
            for animal in ("a", "b"):
                c.execute(identifiers.insert().values(id=str(uuid4()), animal_id=self.ids[animal], tipo="folio", valor="F-9"))
        self.assertEqual(self.find("F-9").status_code, 409)
        self.assertEqual(self.find("A-1001").status_code, 200)

    def test_public_lookup_is_rate_limited(self):
        codes = [self.find("A-1001").status_code for _ in range(31)]
        self.assertEqual(codes[:30], [200] * 30)
        self.assertEqual(codes[30], 429)

    def test_public_lookup_limits_by_viewer_ip_behind_cloudfront(self):
        # Detrás de CloudFront todas las peticiones llegan desde IPs de CloudFront; la IP real del
        # visitante es la última de X-Forwarded-For. Un visitante agotado no bloquea a otro.
        first = lambda: self.client.get("/publico/animales/A-1001", headers={"X-Forwarded-For": "1.1.1.1"})
        other = lambda: self.client.get("/publico/animales/A-1001", headers={"X-Forwarded-For": "9.9.9.9, 2.2.2.2"})
        self.assertEqual([first().status_code for _ in range(31)][-1], 429)
        self.assertEqual(other().status_code, 200)


if __name__ == "__main__":
    unittest.main()
